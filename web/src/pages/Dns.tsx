// Admin -> DNS (design §92): the names the stack's own resolver answers, where it listens, and manual records.
import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Checkbox, Chip, FormControlLabel, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { api } from "../api";

interface Rec { name: string; address: string; source: string; note: string }
interface Overview {
  forward_ad: boolean; ad_zones: { domain: string; servers: string[]; environment: string }[];
  enabled: boolean; address: string; upstream: string[]; manual: { name: string; address: string; note: string }[];
  records: Rec[]; domain: string; state: { running: boolean; address?: string; at: string } | null; agent: boolean; busy: boolean;
}

export default function Dns() {
  const [o, setO] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [address, setAddress] = useState("");
  const [upstream, setUpstream] = useState("");
  const [fwdAd, setFwdAd] = useState(true);
  const [rec, setRec] = useState({ name: "", address: "", note: "" });
  const load = useCallback(() => api.get<Overview>("/api/admin/dns").then((d) => { setO(d); return d; }, (e) => { setError(e.message); }), []);
  useEffect(() => { void load().then((d) => { if (d) { setAddress(d.address); setUpstream(d.upstream.join(", ")); setFwdAd(d.forward_ad); } }); }, [load]);
  if (!o) return error ? <Alert severity="error">{error}</Alert> : null;

  const fail = (e: Error) => setError(e.message);
  const saveSettings = () => api.put("/api/admin/dns/settings", { address, upstream: upstream.split(/[\s,]+/).filter(Boolean), forward_ad: fwdAd })
    .then(() => { setMsg("Saved."); setError(""); void load(); }, fail);
  const addRec = () => api.put("/api/admin/dns/manual", rec).then(() => { setRec({ name: "", address: "", note: "" }); setError(""); void load(); }, fail);
  const delRec = (name: string) => api.del(`/api/admin/dns/manual/${encodeURIComponent(name)}`).then(() => void load(), fail);
  const sw = (op: "enable" | "disable") => api.post(`/api/admin/dns/${op}`).then(() => {
    setMsg(op === "enable" ? "Asked the update agent to start the resolver; it takes under a minute." : "Asked the update agent to stop the resolver.");
    setError(""); void load(); setTimeout(load, 30000);
  }, fail);
  const agentOk = o.agent && !o.busy;
  const running = o.state?.running === true;

  return (
    <Stack spacing={2}>
      <Typography variant="h5">DNS</Typography>
      <Typography variant="body2" color="text.secondary">
        A resolver for the stack&apos;s own names and for environments that have no DNS of their own. It answers the names below and forwards
        everything else to the upstream servers (or the stack host&apos;s own resolvers when none are set). Nothing uses it until you point something at it:
        a DHCP scope, the router, or an Active Directory DNS server&apos;s forwarder for these names (set it to the address below). Whatever answers DNS on your network needs a record for each name listed below (and for the stack host itself); the Admin guide, section "DNS names to create", says which services need one.
      </Typography>
      {msg && <Alert severity="success" onClose={() => setMsg("")}>{msg}</Alert>}
      {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
      {!o.agent && <Alert severity="warning">The update agent isn&apos;t installed on this host, so the resolver can&apos;t be started from here.</Alert>}
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack spacing={1.5}>
          <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Resolver</Typography>
            <Chip size="small" color={running ? "success" : "default"} label={running ? `running on ${o.state?.address}` : o.enabled ? "asked to start" : "off"} />
          </Stack>
          <TextField size="small" label="The stack's address" value={address} onChange={(e) => setAddress(e.target.value)}
            helperText="The host address the resolver listens on (port 53) and answers the stack's names with. Not the host's 127.0.0.53." />
          <TextField size="small" label="Upstream servers" value={upstream} onChange={(e) => setUpstream(e.target.value)}
            helperText="Up to four, separated by commas. Empty: the stack host's own resolvers (the DHCP-provided ones)." />
          <FormControlLabel control={<Checkbox checked={fwdAd} onChange={(e) => setFwdAd(e.target.checked)} />}
            label="Send an environment's Active Directory domain to its domain controllers" />
          {o.forward_ad && o.ad_zones.length > 0 && (
            <Typography variant="caption" color="text.secondary">
              Forwarded now: {o.ad_zones.map((z) => `${z.domain} to ${z.servers.join(", ")} (${z.environment})`).join("; ")}
            </Typography>
          )}
          <Stack direction="row" spacing={1}>
            <Button variant="outlined" onClick={() => void saveSettings()}>Save</Button>
            {!o.enabled || !running
              ? <Button variant="contained" disabled={!agentOk || !o.address} onClick={() => void sw("enable")}>Start the resolver</Button>
              : <Button variant="outlined" color="warning" disabled={!agentOk} onClick={() => void sw("disable")}>Stop the resolver</Button>}
          </Stack>
        </Stack>
      </Paper>
      <Paper variant="outlined" sx={{ p: 2, overflowX: "auto" }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1 }}>Names it answers (VMs are named vm.environment.{o.domain})</Typography>
        <Table size="small">
          <TableHead><TableRow><TableCell>Name</TableCell><TableCell>Address</TableCell><TableCell>From</TableCell><TableCell>Note</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {o.records.map((r) => (
              <TableRow key={r.name}>
                <TableCell>{r.name}</TableCell><TableCell>{r.address || "(set the stack's address)"}</TableCell>
                <TableCell>{r.source}</TableCell><TableCell>{r.note}</TableCell>
                <TableCell>{r.source === "manual" && <Button size="small" onClick={() => void delRec(r.name)}>Remove</Button>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ mt: 2 }}>
          <TextField size="small" label="Name" value={rec.name} onChange={(e) => setRec({ ...rec, name: e.target.value })} />
          <TextField size="small" label="Address" value={rec.address} onChange={(e) => setRec({ ...rec, address: e.target.value })} />
          <TextField size="small" label="Note" value={rec.note} onChange={(e) => setRec({ ...rec, note: e.target.value })} />
          <Button variant="outlined" disabled={!rec.name || !rec.address} onClick={() => void addRec()}>Add a record</Button>
        </Stack>
      </Paper>
    </Stack>
  );
}
