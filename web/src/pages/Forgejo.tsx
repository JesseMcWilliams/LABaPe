// Admin -> Forgejo (design §86): where the stack's git hosting is, whether it answers, how people sign in, and the
// break-glass account (reveal and reset are audited; the update agent does the host-side work).
import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, Link, Paper, Stack, TextField, Typography } from "@mui/material";
import { api } from "../api";

interface Status {
  installed: boolean; suggested_name: string; hostname: string; url: string; ssh_port: number; clone_ssh: string; admin_user: string; admin_groups: string[];
  oidc_secret_stored: boolean; admin_password_stored: boolean; health: { ok: boolean; detail: string } | null;
  mirror: { url: string; exists: boolean; updated: string | null; user_docs_url: string; design_docs_url: string } | null;
  agent: boolean; busy: boolean;
}

export default function Forgejo() {
  const [st, setSt] = useState<Status | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [shown, setShown] = useState<{ username: string; password: string } | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [name, setName] = useState("");
  const load = useCallback(() => api.get<Status>("/api/admin/forgejo").then(setSt, (e) => setError(e.message)), []);
  useEffect(() => { void load(); }, [load]);

  const queue = (path: string, done: string, body?: object) => api.post<{ queued: boolean }>(path, body)
    .then(() => { setMsg(done); setError(""); void load(); setTimeout(load, 30000); }, (e) => setError(e.message));
  const reveal = () => api.post<{ username: string; password: string }>("/api/admin/forgejo/break-glass/reveal")
    .then((r) => { setShown(r); setError(""); }, (e) => setError(e.message));

  if (!st) return error ? <Alert severity="error">{error}</Alert> : null;
  if (!st.installed) {
    return (
      <Stack spacing={2}>
        <Typography variant="h5">Forgejo</Typography>
        <Alert severity="info">
          Forgejo isn&apos;t set up on this stack (no name in <code>LABAPE_FORGEJO_HOSTNAME</code>). Give it a name that resolves to this host
          and the update agent adds the name to the web certificate, starts Forgejo, makes the break-glass administrator and sets up sign-in
          (a minute or two). It needs about 1 GB of memory more; the name has to be in DNS before people can open it.
        </Alert>
        {msg && <Alert severity="success" onClose={() => setMsg("")}>{msg}</Alert>}
        {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
        {!st.agent && <Alert severity="warning">The update agent isn&apos;t installed on this host: run <code>bash container/forgejo/ctl.sh ensure NAME</code> as the service user.</Alert>}
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Stack direction="row" spacing={2} sx={{ alignItems: "flex-start" }}>
            <TextField label="Forgejo's name" size="small" value={name} sx={{ minWidth: 320 }} onChange={(e) => setName(e.target.value)}
              helperText="For example git.example.lan" />
            <Button variant="contained" disabled={!st.agent || st.busy || !(name || st.suggested_name)}
              onClick={() => queue("/api/admin/forgejo/deploy", `Asked the update agent to set Forgejo up as ${name || st.suggested_name}. This page updates when it is done.`, { hostname: name || st.suggested_name })}>
              Set up Forgejo
            </Button>
          </Stack>
        </Paper>
      </Stack>
    );
  }
  const h = st.health;
  const agentOk = st.agent && !st.busy;
  return (
    <Stack spacing={2}>
      <Typography variant="h5">Forgejo</Typography>
      <Typography variant="body2" color="text.secondary">
        Git hosting inside the stack: its certificate is from the platform CA, people sign in through the stack&apos;s provider, and its
        database is in the stack&apos;s PostgreSQL (so the stack backup carries it).
      </Typography>
      {msg && <Alert severity="success" onClose={() => setMsg("")}>{msg}</Alert>}
      {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
      {!st.agent && <Alert severity="warning">The update agent isn&apos;t installed on this host, so the buttons below can&apos;t reach Forgejo&apos;s host-side tools.</Alert>}
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack spacing={1}>
          <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Service</Typography>
            <Chip size="small" color={h?.ok ? "success" : "error"} label={h?.ok ? "answers" : "not answering"} title={h?.detail} />
          </Stack>
          <Typography variant="body2">Web: <Link href={st.url} target="_blank" rel="noreferrer">{st.url}</Link></Typography>
          <Typography variant="body2">Git over SSH: <code>{st.clone_ssh}&lt;owner&gt;/&lt;repository&gt;.git</code> (the host&apos;s own SSH keeps port 22)</Typography>
          <Typography variant="body2" color="text.secondary">
            The name must resolve to this stack&apos;s host; add it to your DNS. It is in the web certificate&apos;s names already.
          </Typography>
        </Stack>
      </Paper>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack spacing={1}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Sign-in</Typography>
          <Typography variant="body2">
            People sign in with the stack&apos;s provider. Members of <code>{st.admin_groups[0]}</code> are Forgejo administrators; members of{" "}
            <code>{st.admin_groups[1]}</code> may sign in; nobody else gets past the provider. Accounts are created on first sign-in.
          </Typography>
          <Typography variant="caption" color="text.secondary">
            Client secret in the secret store: {st.oidc_secret_stored ? "yes" : "not yet (made when sign-in is set up)"}
          </Typography>
          <div>
            <Button variant="outlined" disabled={!agentOk} onClick={() => void queue("/api/admin/forgejo/oidc/apply", "Asked the update agent to set up sign-in; it takes under a minute.")}
              title="Makes the client in the provider, Forgejo's authentication source and turns the password form off. Safe to run again.">
              Set up or repair sign-in
            </Button>
            {" "}
            <Button variant="outlined" disabled={!agentOk} onClick={() => void queue("/api/admin/forgejo/mirror", "Asked the update agent to mirror LABaPe's repository; the first copy can take a minute.")}
              title="Makes the private organization labape and a pull mirror of this stack's LABaPe repository that Forgejo refreshes every 8 hours; run again to fetch now.">
              Mirror the LABaPe repository
            </Button>
            {" "}
            <Button variant="outlined" disabled={!agentOk} onClick={() => void queue("/api/admin/forgejo/envrepo", "Asked the update agent to set up the environments repository.")}
              title="Makes labape/environments, where LABaPe commits each environment's definition, and the token the API uses for it. Safe to run again.">
              Set up the environments repository
            </Button>
            {" "}
            <Button variant="outlined" disabled={!agentOk} onClick={() => void queue("/api/admin/forgejo/runner", "Asked the update agent to set up a CI runner; it takes about a minute.")}
              title="Starts a Forgejo Actions runner (label host). Jobs run inside its own container, without the Docker socket. Safe to run again.">
              Set up a CI runner
            </Button>
          </div>
          {st.mirror && (
            <Typography variant="caption" color="text.secondary">
              {st.mirror.exists
                ? <>The LABaPe repository is mirrored: <Link href={st.mirror.url} target="_blank" rel="noopener">repository</Link>, <Link href={st.mirror.user_docs_url} target="_blank" rel="noopener">guides</Link>, <Link href={st.mirror.design_docs_url} target="_blank" rel="noopener">design and planning documents</Link>. CI workflows go in <code>.forgejo/workflows/</code> with <code>runs-on: host</code>.</>
                : "No mirror of the LABaPe repository yet: press Mirror the LABaPe repository."}
            </Typography>
          )}
        </Stack>
      </Paper>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack spacing={1}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Break-glass account</Typography>
          <Typography variant="body2">
            <code>{st.admin_user}</code> works for the API and for git over HTTPS when the provider is down. Showing or resetting its password is
            written to the audit log.
          </Typography>
          <Stack direction="row" spacing={1}>
            <Button variant="outlined" disabled={!st.admin_password_stored} onClick={() => void reveal()}>Show the password</Button>
            <Button variant="outlined" color="warning" disabled={!agentOk} onClick={() => setConfirm(true)}>Reset the password</Button>
          </Stack>
          {!st.admin_password_stored && <Typography variant="caption" color="text.secondary">No password is stored yet: reset it to make one.</Typography>}
        </Stack>
      </Paper>
      <Dialog open={!!shown} onClose={() => setShown(null)}>
        <DialogTitle>Break-glass password</DialogTitle>
        <DialogContent>
          <DialogContentText>Account <code>{shown?.username}</code>. This view was recorded in the audit log.</DialogContentText>
          <Typography component="pre" sx={{ fontFamily: "monospace", userSelect: "all", mt: 1 }}>{shown?.password}</Typography>
        </DialogContent>
        <DialogActions><Button onClick={() => setShown(null)}>Close</Button></DialogActions>
      </Dialog>
      <Dialog open={confirm} onClose={() => setConfirm(false)}>
        <DialogTitle>Reset the break-glass password?</DialogTitle>
        <DialogContent>
          <DialogContentText>The update agent sets a new password in Forgejo and keeps it in the secret store. The old one stops working.</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirm(false)}>Cancel</Button>
          <Button color="warning" onClick={() => { setConfirm(false); void queue("/api/admin/forgejo/break-glass/reset", "Asked the update agent to reset the password; show it again in a minute."); }}>Reset</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
