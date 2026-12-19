"""The mailbox server end to end (design §95): make an app password for a user, send a message from that mailbox to itself
over submission (465) and read it back over IMAPS (993). The password is never printed. TLS isn't verified (the check
is about delivery, not the certificate).

Usage: mailbox_check.py <user id> [to-address]
       mailbox_check.py <user id> --list     the newest subjects and senders in the user's INBOX (no message is sent)
"""
import email.message
import imaplib
import smtplib
import ssl
import sys
import socket
import time
import uuid
from urllib.parse import urlparse

from oidc_login import LABAPE, login

uid = sys.argv[1]
s = login("labape-admin")
info = s.get(f"{LABAPE}/api/mailbox/info").json()
r = s.post(f"{LABAPE}/api/admin/mailbox/users/{uid}/app-password", json={"description": "zz live check"})
if r.status_code != 200:
    sys.exit(f"app password: {r.status_code} {r.text[:200]}")
user, pw, host = r.json()["username"], r.json()["password"], r.json()["host"]
try:                                   # the server name may not resolve from here: use the web address
    socket.getaddrinfo(host, None)
except OSError:
    print(f"{host} does not resolve here; connecting to {urlparse(LABAPE).hostname}")
    host = urlparse(LABAPE).hostname
ctx = ssl.create_default_context()
ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
if len(sys.argv) > 2 and sys.argv[2] == "--list":
    box = imaplib.IMAP4_SSL(host, info["imaps"], ssl_context=ctx)
    box.login(user, pw)
    box.select("INBOX")
    ids = box.search(None, "ALL")[1][0].split()[-10:]
    for i in ids:
        h = box.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")[1][0][1].decode(errors="replace")
        print(" | ".join(x.strip() for x in h.splitlines() if x.strip()))
    box.logout()
    sys.exit(0)
to = sys.argv[2] if len(sys.argv) > 2 else user
tag = f"labape live check {uuid.uuid4().hex[:8]}"
m = email.message.EmailMessage()
m["From"], m["To"], m["Subject"] = user, to, tag
m.set_content("sent by tools/helpers/live/mailbox_check.py")
with smtplib.SMTP_SSL(host, info["submissions"], context=ctx, timeout=30) as smtp:
    smtp.login(user, pw)
    smtp.send_message(m)
print(f"sent '{tag}' from {user} to {to} through {host}:{info['submissions']}")
box = imaplib.IMAP4_SSL(host, info["imaps"], ssl_context=ctx)
box.login(user, pw)
for _ in range(15):
    for folder in ("INBOX", "Junk"):
        box.select(folder)
        typ, data = box.search(None, "SUBJECT", f'"{tag}"')
        if data and data[0]:
            print(f"arrived in {folder} ({len(data[0].split())} message)")
            box.logout()
            sys.exit(0)
    time.sleep(2)
box.logout()
sys.exit("the message did not arrive in INBOX or Junk within 30 s")
