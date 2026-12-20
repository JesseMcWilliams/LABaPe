# User-docs backlog

User-visible changes not yet covered in `User_Docs/`. One line each; remove a line once a user doc covers it.
- Hyper-V removal: the WSL install guides (`Install-OpenTofu-WSL.md`, `Install-Ansible-WSL.md`) are still a Hyper-V walkthrough under a banner saying so; retire or rewrite them for a libvirt control machine.
- Set up Forgejo from Admin -> Forgejo on a stack without it (Admin guide §24), and the per-stack syslog forwarding files on a host two stacks manage (§17 or host log forwarding).
- Temperature chart on a KVM host's Dashboard page (Admin -> KVM hosts -> host -> Dashboard; it was on the main dashboard in v0.8.6) (Web-Interface-Admin, KVM hosts).
- Admin -> What's new, the dashboard banner, the notification rule switch, and what the update's catch-up does (design §94): Admin guide §9 (Updating).
- NVMe drives and smartctl older than 7.4: the new warning on the Self-tests page and the `SmartctlBackports` installer answer (Admin guide, Self-tests).
- Admin -> Users -> Email (set a user's address, forward their mail outside) and Admin -> Mail -> Internal email domain (Admin guide, Users and Mail); `deploy.sh --mail-host` for Authentik's mail (Install guide, Authentik).
- Admin -> DNS: DHCP VMs get names at their found address, and the alert when the resolver stops answering (Admin guide §26).
- Admin -> Users -> Email: *Copy their mail to* (admins only), and that the address is set in Authentik too (LABaPe makes its own narrow account, authentik-mailer, on first use; it needs akadmin's stored password) (Admin guide, Users).
- Admin -> Mail -> Mailboxes: *Send LABaPe's own mail through this server* (what it changes, that Settings -> Email stays the outside relay) (Admin guide, Mail).
- Admin -> Mail -> Mailboxes: outside addresses go out through Settings -> Email (Admin guide, Mail).
- Installer: the mailbox server answers `InstallMailbox`, `MailDomain`, `MailboxHostname` (deploy README done; Admin guide, Mail).
- Admin -> Mail -> Mailboxes: *Change name* for the server name after set-up (it must resolve to the stack; the certificate follows) (Admin guide, Mail).
- The mailbox server's name in a browser redirects to the My mailbox page (Admin guide, Mail; Web interface guide, My mailbox).
- My mailbox: the list of your app passwords, Remove, and the limit of 5 (Web interface guide, My mailbox).
- My mailbox (user menu): mail client settings and an app password for your own mailbox (Web interface guide, new section "My mailbox"; HelpHere already points at it).
- Admin -> Mail -> Mailboxes: a changed address renames the mailbox; the mailbox mail is in the stack backup and restore (Admin guide, Mail and Backup).
- Admin -> Mail -> Mailboxes (Stalwart): set up, app passwords, catch-all, domain rules (Admin guide, Mail; Web interface guide: reading mail with a client). Design §95.
