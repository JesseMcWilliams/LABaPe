# Plan: users' internal email addresses and selective forwarding

> **Stage: Planning, partly built.** Asked 2026-12-16 after adm.jesse needed an address (`adm.jesse@jlm.abq`) to finish a Forgejo account. **Built 2026-12-16: U1, U2, U3, U4 and the Authentik address sync** (details in §6 and §7). M2 is not. Questions 245-248.

## 1. Decisions so far

| # | Decision |
|---|---|
| 1 | **Default internal domain:** Settings -> Email gets "Internal email domain" (for example `jlm.abq`). A user who signs in with no email gets `username@<domain>`; it never overwrites an address a person or an admin has set. |
| 2 | **Editable address:** Admin -> Users lets an admin set or clear a user's email (`users.email`). An admin-set address wins over what the sign-in provider sends; the user's sign-in no longer overwrites it. |
| 3 | **Selective forwarding, two ways (answered "1 and 2"):** per user, a switch *Forward this user's mail* that adds the address to the relay match list (`stack_mail.relay_regex`, Mailpit's `MP_SMTP_RELAY_MATCHING`), so it goes to the upstream SMTP server unchanged; and an optional *Forward to* outside address per user, which needs forwarding code of LABaPe's own because Mailpit relays an address as written and cannot rewrite it. |

## 2. What Mailpit does and doesn't do

- One shared inbox; no mailbox per user. Its page is behind LABaPe's sign-in (admins only).
- The relay (`stack_mail.py`) passes recipients matching a list of addresses or domains to the real server; the rest stay in the inbox.
- It cannot rewrite a recipient. Rewriting (`adm.jesse@jlm.abq` to an outside address) means a small forwarder: read the caught message through Mailpit's API, send a copy to the outside address through Settings -> Email, mark it forwarded. Questions 246-247.

## 3. Answered 2026-12-16

Q245 yes (the address goes to Authentik too), Q246 poll Mailpit every minute, Q247 admins only set a forward-to address, Q248 Stalwart first and beside Mailpit. Still to build: U3 (forward-to address and the polling forwarder), the Authentik address sync, M2 (its own plan).

## 3a. Was open

| Q | Question |
|---|---|
| 245 | Does the user's email also go to Authentik (so Forgejo and other apps get it), or stay in LABaPe only? |
| 246 | The rewrite forwarder: poll Mailpit's API every minute, or hook a Mailpit webhook (`MP_WEBHOOK_URL`) so it runs when a message arrives? |
| 248 | Which mailbox server to evaluate first (Stalwart looks the best fit for OIDC users and one container), and does it replace Mailpit for the stack's own mail or sit beside it? |
| 247 | Who may set their own forward-to address: only admins, or each user on their own profile (it would send their mail outside the lab)? |

## 4. Authentik's own email (U4) and a mailbox server (M2)

Decided 2026-12-16. Authentik (`tools/authentik-test/compose.yaml`) has no SMTP settings, so it can't send password recovery, verification or notification mail. **U4:** point it at the stack's Mailpit (`AUTHENTIK_EMAIL__HOST/PORT/FROM`, no TLS on the internal network), with a from-address in the internal domain.

**M2, the step up from Mailpit: a mail server with a mailbox per user.** Mailpit has one shared inbox and no accounts. Candidates to compare (from memory; check versions, licences and container support before choosing):

| Candidate | Fit |
|---|---|
| Stalwart Mail Server | One small container (SMTP, IMAP, JMAP, web admin); users from its own directory, LDAP or OIDC, so Authentik accounts could own mailboxes; aliases and forwarding rules built in |
| docker-mailserver | Postfix and Dovecot, configured by files; LDAP; no admin UI of its own |
| Mailcow, Mailu | Full suites with web mail and admin; heavier, several containers |

What it must do for LABaPe: a mailbox for each stack user (created from the user list), an alias or forwarder per user (replacing the rewrite forwarder of U3), a catch-all so nothing is lost, the platform CA's certificate, and a way for LABaPe's own mail to keep going to Mailpit or switch to it. Mailpit stays as the test inbox. Question 248 asks which to evaluate first.

## 5. Batches

U4: Authentik sends mail through Mailpit. M2: the mailbox server (a plan of its own once the candidate is chosen). U1: the default domain and the editable address (migration none; `users.email` exists). U2: the pass-through switch feeding the relay list. U3: the forward-to address and the forwarder. Each ends with a user-docs backlog line.

## 6. As built (2026-12-16)

- **U1:** `stack_mail.internal_domain` (Admin -> Mail, "Internal email domain"); `users.email_locked` and `users.forward_mail` (migration 0048). Sign-in keeps an address an admin set; otherwise the provider's address, else the one the user already had, else `username@domain` (`stack_mail.default_address`). `PUT /api/admin/users/{id}/mail` `{email, forward_mail}` (Admin -> Users -> Email); a blank address clears the lock.
- **U2:** a user with `forward_mail` and an address (not disabled) is added to Mailpit's relay match list (`stack_mail.forwarded_addresses`, merged in `apply`). It takes effect when Admin -> Mail's relay is on and set to forward only the listed addresses; with "every recipient" nothing more is needed.
- **U4:** `tools/authentik-test/deploy.sh --mail-host H [--mail-port 1025] [--mail-from A]` writes `AUTHENTIK_EMAIL__*` into its `.env`. The installer (`stack_auth`) passes `--mail-host <MailBind>` and `--mail-from authentik@<web name>` unless MailBind is a loopback address; Authentik's containers must be able to reach Mailpit's port (Admin -> Mail -> listen).
- Not seen in a browser; the pages are type-checked only by the image build. Answer to question 245 (does Authentik get the address too) is still open: nothing writes the address to Authentik.

## 7. U3 and the Authentik address (built 2026-12-16, after questions 245-248)

- **U3:** `users.forward_to` and `users.forward_since` (migration 0049), set by admins only (`PUT /api/admin/users/{id}/mail`, field *Copy their mail to*). `mailforward.py`, run by the worker every ~55 s: lists Mailpit's messages, and for one addressed (To or Cc) to a user with a `forward_to`, received after `forward_since` and not tagged `forwarded`, sends the original through Settings -> Email to the outside address and tags it `forwarded`. The copy carries `X-Tags: forwarded`, so a Settings -> Email that points at Mailpit (the default) tags it on arrival and never loops. A failed copy leaves the message untagged and is retried the next minute. The outside address joins Mailpit's relay list. Mail from before the address was set is not copied.
- **Authentik (question 245):** `authentik_mail.sync` PATCHes `email` on the user's Authentik account, with the elevated account `authentik-rotator` (the directory token stays read-only). It runs when an admin saves the address and when a sign-in gave LABaPe a default one; best effort, the page says why when it couldn't.
- Not seen live or in a browser. Not done: Bcc recipients (only the headers are read); a message that Mailpit holds beyond its newest 100 isn't seen.
