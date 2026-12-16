# Plan: users' internal email addresses and selective forwarding

> **Stage: Planning.** Asked 2026-12-16 after adm.jesse needed an address (`adm.jesse@jlm.abq`) to finish a Forgejo account. Nothing is built. Questions 245-247.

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

## 3. Open

| Q | Question |
|---|---|
| 245 | Does the user's email also go to Authentik (so Forgejo and other apps get it), or stay in LABaPe only? |
| 246 | The rewrite forwarder: poll Mailpit's API every minute, or hook a Mailpit webhook (`MP_WEBHOOK_URL`) so it runs when a message arrives? |
| 247 | Who may set their own forward-to address: only admins, or each user on their own profile (it would send their mail outside the lab)? |

## 4. Batches

U1: the default domain and the editable address (migration none; `users.email` exists). U2: the pass-through switch feeding the relay list. U3: the forward-to address and the forwarder. Each ends with a user-docs backlog line.
