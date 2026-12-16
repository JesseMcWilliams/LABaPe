// Admin -> What's new (plan Planning_Upgrade-Catch-Up.md): the release notes since the release an admin last read,
// and the notes the update's catch-up left: what it did, what it skipped and why, what to do next.
import { useCallback, useEffect, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Alert, Button, Chip, Paper, Stack, Typography } from "@mui/material";
import { api } from "../api";
import Markdown from "../components/Markdown";

export interface Note { id: string; level: string; title: string; body: string; link: string; release: string; at: string }
export interface WhatsNewInfo {
  version: string; seen: string; unseen: number; notes: Note[];
  releases: { version: string; date: string; markdown: string }[];
  agent: { known: boolean; current: boolean | null; out_of_date: boolean };
}

export default function WhatsNew() {
  const [d, setD] = useState<WhatsNewInfo | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api.get<WhatsNewInfo>("/api/admin/whatsnew").then(setD, (e) => setError(e.message)), []);
  useEffect(() => { void load(); }, [load]);
  if (!d) return error ? <Alert severity="error">{error}</Alert> : null;
  const dismiss = (id: string) => api.post<WhatsNewInfo>(`/api/admin/whatsnew/notes/${encodeURIComponent(id)}/dismiss`).then(setD, (e) => setError(e.message));
  const seen = () => api.post<WhatsNewInfo>("/api/admin/whatsnew/seen").then(setD, (e) => setError(e.message));
  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ alignItems: "center" }}>
        <Typography variant="h5" sx={{ flexGrow: 1 }}>What&apos;s new</Typography>
        <Typography variant="caption" color="text.secondary">Running {d.version}{d.seen ? `; last read ${d.seen}` : ""}</Typography>
      </Stack>
      {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
      {d.agent.out_of_date && (
        <Alert severity="warning">
          The update agent on this host is older than this release, so some buttons (Web proxy, Forgejo, DNS, mail) may not work. Run
          <code> bash deploy/update-agent/install.sh</code> in the stack&apos;s checkout as the service user; later updates keep it current by themselves.
        </Alert>
      )}
      <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>What the update did, and what is left for you</Typography>
      {d.notes.length === 0 && <Typography variant="body2" color="text.secondary">Nothing to report.</Typography>}
      {d.notes.map((n) => (
        <Alert key={n.id} severity={n.level === "warning" ? "warning" : "info"}
          action={<>
            {n.link && <Button size="small" component={RouterLink} to={n.link.startsWith("/") ? n.link : `/${n.link}`}>Open</Button>}
            <Button size="small" onClick={() => void dismiss(n.id)}>Dismiss</Button>
          </>}>
          <strong>{n.title}.</strong> {n.body}
          <Typography variant="caption" color="text.secondary" component="div">{n.release}, {new Date(n.at).toLocaleString()}</Typography>
        </Alert>
      ))}
      <Stack direction="row" sx={{ alignItems: "center" }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, flexGrow: 1 }}>Release notes</Typography>
        {d.releases.length > 0 && <Button size="small" onClick={() => void seen()}>Mark as read</Button>}
      </Stack>
      {d.releases.length === 0 && <Typography variant="body2" color="text.secondary">You have read the notes for {d.version}.</Typography>}
      {d.releases.map((r) => (
        <Paper key={r.version} variant="outlined" sx={{ p: 2 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: "center", mb: 1 }}>
            <Typography variant="h6">{r.version}</Typography>
            {r.date && <Chip size="small" label={r.date} />}
          </Stack>
          <Markdown text={r.markdown} />
        </Paper>
      ))}
    </Stack>
  );
}
