// My mailbox (design §95): what a mail client needs for the signed-in user's own mailbox on the stack's mailbox server,
// and a button for an app password (shown once). Open to everyone who signs in; the server itself is set up on Admin -> Mail.
import { useEffect, useState } from "react";
import { Alert, Button, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { api } from "../api";
import { ActionButton } from "../components/Confirm";
import { Field } from "../forms";

interface Info { enabled: boolean; host?: string; imaps?: number; submissions?: number; domain?: string; address?: string }
interface PwList { items: { id: string; description: string }[]; limit: number }
interface AppPassword { username: string; password: string; host: string }

export default function MyMailbox() {
  const [info, setInfo] = useState<Info | null>(null);
  const [desc, setDesc] = useState("mail client");
  const [pw, setPw] = useState<AppPassword | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [list, setList] = useState<PwList | null>(null);

  const loadList = () => api.get<PwList>("/api/mailbox/app-passwords").then(setList, (e) => setError(e.message));
  useEffect(() => {
    api.get<Info>("/api/mailbox/info").then((i) => { setInfo(i); if (i.enabled && i.address) void loadList(); }, (e) => setError(e.message));
  }, []);

  const make = () => {
    setBusy(true); setError("");
    api.post<AppPassword>("/api/mailbox/app-password", { description: desc.trim() || "mail client" })
      .then((p) => { setPw(p); return loadList(); }).catch((e) => setError(e.message)).finally(() => setBusy(false));
  };

  return (
    <Stack spacing={2} sx={{ maxWidth: 720 }}>
      <Typography variant="h5">My mailbox</Typography>
      {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
      {info && !info.enabled && <Alert severity="info">The stack has no mailbox server turned on. An admin sets it up on Admin -&gt; Mail.</Alert>}
      {info?.enabled && !info.address && (
        <Alert severity="info">
          You have no mailbox: your email address isn&apos;t in the internal domain ({info.domain}). Ask an admin to change it on Admin -&gt; Users.
        </Alert>
      )}
      {info?.enabled && info.address && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Stack spacing={1.5}>
            <Typography variant="body2" color="text.secondary">
              Read your mail with any mail client. Use the settings below and an app password (your own sign-in password doesn&apos;t work here).
              The server is internal only: it doesn&apos;t send or receive mail from outside the lab.
            </Typography>
            <Typography variant="body2">Address and user name: <b>{info.address}</b></Typography>
            <Typography variant="body2">Server: <b>{info.host}</b></Typography>
            <Typography variant="body2">Incoming (IMAP over TLS): port <b>{info.imaps}</b>. Outgoing (SMTP over TLS): port <b>{info.submissions}</b>.</Typography>
            <Typography variant="body2" color="text.secondary">
              The certificate comes from the stack&apos;s platform CA; install that CA in your mail client&apos;s trust if it warns.
            </Typography>
            <Stack direction="row" spacing={2} sx={{ alignItems: "flex-start", flexWrap: "wrap" }}>
              <Field label="Name for this password" size="small" value={desc} onChange={(e) => setDesc(e.target.value)} sx={{ minWidth: 240 }}
                help="So you can tell your passwords apart, for example the name of the device" />
              <Button variant="contained" size="small" disabled={busy || (!!list && list.items.length >= list.limit)} onClick={make}
                title="Makes a new app password for your mailbox; it is shown once">Make an app password</Button>
            </Stack>
            {list && list.items.length >= list.limit && (
              <Alert severity="info">You have {list.items.length} app passwords, the most the server allows. Remove one you no longer use to make another.</Alert>
            )}
            {list && list.items.length > 0 && (
              <Table size="small" aria-label="Your app passwords">
                <TableHead><TableRow><TableCell>Your app passwords ({list.items.length} of {list.limit})</TableCell><TableCell /></TableRow></TableHead>
                <TableBody>
                  {list.items.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell>{p.description || "(no name)"}</TableCell>
                      <TableCell align="right">
                        <ActionButton size="small" color="error" tip="Remove this app password: a mail client using it stops working"
                          confirm={{ title: "Remove this app password?", body: `Mail clients signed in with "${p.description || "this password"}" will stop working. You can make a new one at any time.`, confirmLabel: "Remove" }}
                          onClick={() => api.del<PwList>(`/api/mailbox/app-passwords/${encodeURIComponent(p.id)}`).then(setList).catch((e) => setError(e.message))}>
                          Remove
                        </ActionButton>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {pw && (
              <Alert severity="warning" onClose={() => setPw(null)}>
                Shown once, copy it now. User <b>{pw.username}</b>, password <code>{pw.password}</code>, server <b>{pw.host}</b>.
              </Alert>
            )}
          </Stack>
        </Paper>
      )}
    </Stack>
  );
}
