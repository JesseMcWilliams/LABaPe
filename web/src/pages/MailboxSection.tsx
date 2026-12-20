// Admin -> Mail -> Mailboxes (design §95): Stalwart, a real mailbox for each user whose address is in the internal domain.
// Off until set up here; the update agent starts it, LABaPe then configures it and keeps accounts, forwards and the certificate.
import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Checkbox, FormControlLabel, Paper, Stack, Typography } from "@mui/material";
import { api } from "../api";
import { Field } from "../forms";

interface MailboxStatus {
  available: boolean; enabled: boolean; hostname: string; domain: string; bootstrapped: boolean; catch_all: boolean; bind: string; own_mail: boolean; own_mail_ready: boolean;
  ok: boolean; error: string; note: string; at: string; accounts: number; agent_installed: boolean;
}
interface AppPassword { username: string; password: string; host: string }

export default function MailboxSection({ stackAddress }: { stackAddress: string }) {
  const [s, setS] = useState<MailboxStatus | null>(null);
  const [host, setHost] = useState<string | null>(null);
  const [bind, setBind] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pw, setPw] = useState<AppPassword | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api.get<MailboxStatus>("/api/admin/mailbox").then(setS).catch((e) => setMsg({ ok: false, text: e.message })), []);
  useEffect(() => { void load(); const t = window.setInterval(() => void load(), 15000); return () => window.clearInterval(t); }, [load]);
  if (!s || !s.available) return null;

  const run = (fn: () => Promise<unknown>, done: string) => {
    setBusy(true); setMsg(null);
    fn().then(() => { setMsg({ ok: true, text: done }); return load(); }).catch((e) => setMsg({ ok: false, text: e.message })).finally(() => setBusy(false));
  };
  const hostValue = host ?? (s.hostname || (s.domain ? `mail.${s.domain}` : ""));
  const bindValue = bind ?? (s.bind || stackAddress);
  const ready = s.enabled && s.bootstrapped && s.ok;
  const nameChanged = hostValue.trim().toLowerCase() !== s.hostname;

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack spacing={1.5}>
        <Typography variant="h6">Mailboxes</Typography>
        <Typography variant="body2" color="text.secondary">
          A mailbox server (Stalwart) beside Mailpit: every user whose address is in the internal domain ({s.domain || "not set: see Settings above"}) gets a real mailbox,
          read with any mail client over IMAPS (993) and sent through port 465, signing in with an app password. Mail to an address nobody has goes to
          <code> postmaster</code> when the catch-all is on. A user&apos;s forward-to address is applied inside the server. It is internal only: no outside delivery.
          The mail ports are published past the host&apos;s firewall, so give an address on a network you trust.
        </Typography>
        {msg && <Alert severity={msg.ok ? "success" : "error"} onClose={() => setMsg(null)}>{msg.text}</Alert>}
        {s.enabled && !ready && !s.error && <Alert severity="info">{s.note || "Starting: LABaPe sets the server up on its next pass (about two minutes)."}</Alert>}
        {s.enabled && s.error && <Alert severity="error">{s.error}</Alert>}
        {ready && <Alert severity="success">Running for {s.domain} as {s.hostname}: {s.accounts} mailboxes{s.at ? `, checked ${new Date(s.at).toLocaleTimeString()}` : ""}.</Alert>}
        {!s.enabled && (
          <Stack direction="row" spacing={2} sx={{ alignItems: "flex-start", flexWrap: "wrap" }}>
            <Field label="Server name" size="small" value={hostValue} sx={{ minWidth: 240 }} onChange={(e) => setHost(e.target.value)}
              help="The name mail clients use; point your DNS (Admin -> DNS) at this stack. Its certificate comes from the platform CA" />
            <Field label="Publish on address" size="small" value={bindValue} sx={{ minWidth: 200 }} onChange={(e) => setBind(e.target.value)}
              help="This stack's address; 127.0.0.1 keeps it to this host" />
            <Button variant="contained" size="small" disabled={busy || !s.domain || !s.agent_installed}
              title={s.domain ? "The update agent starts the server" : "Set the internal email domain first"}
              onClick={() => run(() => api.post("/api/admin/mailbox/enable", { hostname: hostValue, bind: bindValue }), "Starting the mail server: the update agent is on it.")}>
              Set up
            </Button>
          </Stack>
        )}
        {s.enabled && (
          <Stack direction="row" spacing={2} sx={{ alignItems: "flex-start", flexWrap: "wrap" }}>
            <Field label="Server name" size="small" value={hostValue} sx={{ minWidth: 280 }} onChange={(e) => setHost(e.target.value)}
              help="The name mail clients use, such as mail.jlm.lan. It must resolve to this stack (Admin -> DNS); a new certificate follows within a few minutes" />
            <Button size="small" variant="outlined" disabled={busy || !nameChanged || !hostValue.trim()}
              onClick={() => run(() => api.put("/api/admin/mailbox/hostname", { hostname: hostValue }).then(() => setHost(null)), "Saved: the certificate for the new name follows at the next pass or with Sync now.")}>
              Change name
            </Button>
          </Stack>
        )}
        {s.enabled && (
          <Stack direction="row" spacing={2} sx={{ alignItems: "center", flexWrap: "wrap" }}>
            <FormControlLabel label="Catch-all to postmaster" control={<Checkbox checked={s.catch_all} disabled={busy}
              onChange={(e) => run(() => api.put("/api/admin/mailbox/catch-all", { catch_all: e.target.checked }), "Saved: applied at the next pass or with Sync now.")} />} />
            <FormControlLabel label="Send LABaPe's own mail through this server" control={<Checkbox checked={s.own_mail} disabled={busy || !s.bootstrapped}
              onChange={(e) => run(() => api.put("/api/admin/mailbox/own-mail", { own_mail: e.target.checked }), "Saved: applied at the next pass or with Sync now.")} />} />
            {s.own_mail && !s.own_mail_ready && <Typography variant="caption" color="text.secondary">Waiting for the next pass to make its login.</Typography>}
            <Button size="small" disabled={busy || !s.bootstrapped} onClick={() => run(() => api.post("/api/admin/mailbox/sync", {}), "Synced.")}>Sync now</Button>
            <Button size="small" disabled={busy || !ready} onClick={() => api.post<AppPassword>("/api/mailbox/app-password", { description: "mail client" })
              .then(setPw).catch((e) => setMsg({ ok: false, text: e.message }))}
              title="An app password for your own mailbox, shown once">My app password</Button>
            <Button size="small" color="warning" disabled={busy} onClick={() => run(() => api.post("/api/admin/mailbox/disable", {}), "Stopping the mail server (its mail is kept).")}>Turn off</Button>
          </Stack>
        )}
        {pw && (
          <Alert severity="warning" onClose={() => setPw(null)}>
            Shown once. Server <b>{pw.host}</b>, user <b>{pw.username}</b>, password <code>{pw.password}</code> (IMAPS 993, submission 465).
          </Alert>
        )}
      </Stack>
    </Paper>
  );
}
