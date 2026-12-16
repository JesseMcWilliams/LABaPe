// Admin -> Web proxy (design §88): what Caddy serves in front of the stack, and extra sites an admin adds (a name, an
// upstream, who may see it). The update agent writes them as Caddy snippets, checks them and reloads Caddy.
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert, Button, Checkbox, Chip, FormControlLabel, MenuItem, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField,
  Typography,
} from "@mui/material";
import { api } from "../api";

interface Entry { name: string; upstream: string; auth: string; insecure: boolean; note: string }
interface Served { hosts: string[]; paths: string[]; upstreams: string[]; listen?: string[] }
interface State {
  at: string; ok: boolean; message: string; served: Served[];
  certificate: { names?: string[]; not_after?: string; issuer?: string }; caddyfile: string;
}
interface Overview { entries: Entry[]; state: State | null; reserved: string[]; agent: boolean; busy: boolean }

export default function WebProxy() {
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState<Entry>({ name: "", upstream: "", auth: "none", insecure: false, note: "" });
  const load = useCallback(() => api.get<Overview>("/api/admin/webproxy").then(setO, (e) => setError(e.message)), []);
  useEffect(() => { void load(); }, [load]);
  // A stack the agent has never read (a Director just updated) has nothing to show: ask once, then look again.
  const asked = useRef(false);
  const needRead = !!o && !o.state && o.agent && !o.busy;
  useEffect(() => {
    if (!needRead || asked.current) return;
    asked.current = true;
    void api.post("/api/admin/webproxy/refresh").then(() => { setTimeout(load, 8000); setTimeout(load, 30000); }, () => undefined);
  }, [needRead, load]);
  if (!o) return error ? <Alert severity="error">{error}</Alert> : null;

  const done = (text: string) => { setMsg(text); setError(""); void load(); setTimeout(load, 20000); setTimeout(load, 60000); };
  const save = () => api.put("/api/admin/webproxy/entries", form).then(() => {
    done(`Asked the update agent to serve ${form.name}. It checks the new set before Caddy reloads; the result shows below within a minute.`);
    setForm({ name: "", upstream: "", auth: "none", insecure: false, note: "" });
  }, (e) => setError(e.message));
  const remove = (name: string) => api.del(`/api/admin/webproxy/entries/${encodeURIComponent(name)}`)
    .then(() => done(`Asked the update agent to stop serving ${name}.`), (e) => setError(e.message));
  const refresh = () => api.post("/api/admin/webproxy/refresh").then(() => done("Asked the update agent to read Caddy again."), (e) => setError(e.message));
  const mine = new Set(o.entries.map((e) => e.name));
  const st = o.state;
  const agentOk = o.agent && !o.busy;
  const rows = (st?.served ?? []).filter((s) => s.hosts.length > 0 || s.upstreams.length > 0);

  return (
    <Stack spacing={2}>
      <Typography variant="h5">Web proxy</Typography>
      <Typography variant="body2" color="text.secondary">
        Caddy answers for the stack. Here you see what it serves and can add other sites behind the stack&apos;s certificate, each a name that
        resolves to this host and an upstream it forwards to. The stack&apos;s own sites (this interface, Forgejo, Authentik, the mail page) can&apos;t be
        changed here.
      </Typography>
      {msg && <Alert severity="success" onClose={() => setMsg("")}>{msg}</Alert>}
      {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
      {!o.agent && <Alert severity="warning">The update agent isn&apos;t installed on this host, so changes can&apos;t be applied from here.</Alert>}
      {st && <Alert severity={st.ok ? "info" : "error"}>Last apply {new Date(st.at).toLocaleString()}: {st.message}</Alert>}
      <Paper variant="outlined" sx={{ p: 2, overflowX: "auto" }}>
        <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: 1 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Sites Caddy serves</Typography>
          <Button size="small" disabled={!agentOk} onClick={() => void refresh()}>Read again</Button>
        </Stack>
        {!st && <Typography variant="body2" color="text.secondary">Nothing read from the host yet: the update agent has been asked to read Caddy (press Read again if this stays empty).</Typography>}
        <Table size="small">
          <TableHead><TableRow><TableCell>Name</TableCell><TableCell>Forwards to</TableCell><TableCell>Source</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {rows.map((s, i) => {
              const added = s.hosts.some((h) => mine.has(h));
              const e = o.entries.find((x) => s.hosts.includes(x.name));
              return (
                <TableRow key={i}>
                  <TableCell>{s.hosts.join(", ") || "(any name)"}{s.paths.length ? ` ${s.paths.join(", ")}` : ""}</TableCell>
                  <TableCell>{s.upstreams.join(", ")}</TableCell>
                  <TableCell>{added ? <Chip size="small" color="primary" label={e?.auth === "admin" ? "added here, admins only" : "added here"} /> : <Chip size="small" label="built in" />}</TableCell>
                  <TableCell align="right">{added && e && <Button size="small" color="warning" disabled={!agentOk} onClick={() => void remove(e.name)}>Remove</Button>}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        {o.entries.filter((e) => !rows.some((s) => s.hosts.includes(e.name))).map((e) => (
          <Typography key={e.name} variant="caption" component="div" color="text.secondary">
            {e.name} → {e.upstream} is saved but not served yet (or the last apply failed).{" "}
            <Button size="small" disabled={!agentOk} onClick={() => void remove(e.name)}>Remove</Button>
          </Typography>
        ))}
      </Paper>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1 }}>Add a site</Typography>
        <Stack spacing={2} sx={{ maxWidth: 560 }}>
          <TextField label="Name" size="small" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
            helperText="A host name that resolves to this host, such as wiki.lab.lan. It joins the web certificate's names." />
          <TextField label="Upstream" size="small" value={form.upstream} onChange={(e) => setForm({ ...form, upstream: e.target.value })}
            helperText="Where it forwards to: host:port, or http:// or https:// in front (for example https://wiki.lab:8443)." />
          <TextField select label="Who may open it" size="small" value={form.auth} onChange={(e) => setForm({ ...form, auth: e.target.value })}>
            <MenuItem value="none">Anyone who can reach the name</MenuItem>
            <MenuItem value="admin">Signed-in LABaPe admins only</MenuItem>
          </TextField>
          {form.upstream.startsWith("https://") && (
            <FormControlLabel control={<Checkbox checked={form.insecure} onChange={(e) => setForm({ ...form, insecure: e.target.checked })} />}
              label="Don't verify the upstream's certificate (it is self-signed or from another CA)" />
          )}
          <TextField label="Note" size="small" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
          <div><Button variant="contained" disabled={!agentOk || !form.name || !form.upstream} onClick={() => void save()}>Add or change</Button></div>
        </Stack>
      </Paper>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Certificate</Typography>
        {st?.certificate?.names ? (
          <>
            <Typography variant="body2">One certificate carries every name: {st.certificate.names.join(", ")}.</Typography>
            <Typography variant="caption" color="text.secondary" component="div">
              Valid until {st.certificate.not_after}. {st.certificate.issuer}
            </Typography>
          </>
        ) : <Typography variant="body2" color="text.secondary">
          {st ? `This stack's Caddyfile is ${st.caddyfile}: each site gets its own certificate from Caddy.` : "Not read yet."}
        </Typography>}
        <Typography variant="caption" color="text.secondary" component="div">
          Names the stack keeps for itself: {o.reserved.join(", ")}.
        </Typography>
      </Paper>
    </Stack>
  );
}
