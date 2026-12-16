# Plan: upgrades that catch a stack up, and a What's new page (2026-12-16)

> **Stage: built 2026-12-16 (design §94); questions 249-252 answered below.** Prompted by the Director's update from v0.8.4 to v0.8.5: it ran an October update agent that predates Forgejo, the Web proxy, DNS and the agent's self-refresh, so nothing that the new release needs from the agent happened, and nothing told the admin.

## 1. What went wrong

| Fact | Consequence |
|---|---|
| The update is run by the *installed* agent (`~/.local/libexec/labape-update.sh`), not the one in the new release | New steps the release adds to the agent (Forgejo's post-update, the agent's self-refresh) cannot run on the update that brings them; the first update with the new agent is the *next* one |
| An older agent also rejects actions it doesn't know (`webproxy`, `forgejo`, `dns`, `mail`) | Pages for them work but their buttons fail or do nothing |
| Compose starts every service that isn't parked, so Forgejo ran unconfigured on an upgraded stack | No name, no sign-in; nothing said so |

## 2. Proposal

1. **A catch-up script in the release**, `container/post-update.sh`: ordered, idempotent steps, each recorded in `update/catchup.json` by id so a step that succeeded is not repeated. Steps so far: `agent` (install the release's agent file, by `mv` so a running run isn't disturbed), `forgejo` (today's `ctl.sh post-update`), `webproxy-read`, `hostsetup` (nothing needed, the monitoring tick does it). New features add a step instead of a line in the agent.
2. **The agent runs it after every successful update**, as the *release's* script (the checkout is already the new tree), so a new feature never needs a newer agent. The agent's own self-refresh becomes step `agent`, and the update that installs it hands the rest of the work to the new copy (`exec` of the new agent with `post_update` as its request).
3. **A bridge for agents that predate this**: every agent already runs `container/stores/stores.sh unseal` from the new tree while it starts the release. `unseal` gains one line: if `update/catchup.json` is behind, install the release's agent file and queue a `post_update` request. The path unit then starts the (now new) agent again once the old run exits and the catch-up runs. After one such update no stack needs the bridge.
4. **Agent version on the Updates page**: the agent writes its own file's hash to `update/agent.json`; the API compares it with the repository's copy and shows "the update agent is out of date: run `bash deploy/update-agent/install.sh`" (for an agent too old to fix itself).

## 3. What's new

A page (and a bell on the Dashboard, shown until dismissed) with, per release since the one the admin last saw:
- the release's CHANGELOG section (bundled into the image, so it needs no network);
- **upgrade notes** the catch-up steps write (`update/whatsnew.json`): what the update did ("Forgejo was set up as git.example.lan"), what it skipped and why ("Forgejo not enabled: this host has under 2 GB"; "DNS names to create: git.example.lan"), and what the admin should do, each with a link to the page that does it.
Notes are kept per release, shown to admins, and appear in the existing Notifications page's channels as one summary message when the admin has a channel set up.

## 4. Decisions (2026-12-16)

Q249 bridge in `stores.sh unseal`: yes, fully automated. Q250 What's new: a page and a banner. Q251 notes through the notification channels: yes, off by default (a per-rule switch). Q252 Forgejo on an upgrade: offered as a button only. All built; the catch-up steps are `agent` and `forgejo`. Not built: the agent's hash on the Updates dialog (the What's new page and the banner carry the warning).

## 5. The questions as asked

- **Q249.** Is the bridge in `stores.sh unseal` acceptable (it is a script named for something else, but it is the one hook every old agent runs from the new tree), or would you rather old agents be fixed only by a one-line manual command shown on the Updates page?
- **Q250.** What's new: a page under Admin with a dashboard banner, or only the dashboard banner linking to the release notes? (Proposed: both, as in section 3.)
- **Q251.** Should the upgrade notes also go out through the Notifications channels (mail, webhook) as one message per update? (Proposed: yes, off by default.)
- **Q252.** Forgejo on an upgraded stack: set it up automatically when the name can be derived and memory allows (today's rule, which the old agent never ran), or only offer **Set up Forgejo** on its page and say so in What's new? (Proposed: only offer, since it adds containers and a DNS name to an existing stack.)
