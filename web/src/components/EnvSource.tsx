import { useEffect, useState } from "react";
import { Link, Paper, Stack, Typography } from "@mui/material";
import { api, fmtTime } from "../api";

interface Source {
  available: boolean; reason?: string; repo_url?: string; file_url?: string; history_url?: string;
  clone_https?: string; clone_ssh?: string; recorded?: boolean; last?: { message: string; when: string; sha: string } | null;
}

/** Where this environment's definition is kept in Forgejo (design §90): the file, its history and the latest commit. */
export default function EnvSource({ envId }: { envId: number }) {
  const [s, setS] = useState<Source | null>(null);
  useEffect(() => {
    api.get<Source>(`/api/environments/${envId}/source`).then(setS).catch(() => setS(null));
  }, [envId]);
  if (!s) return null;
  return (
    <>
      <Typography variant="h6">Source</Typography>
      <Paper variant="outlined" sx={{ p: 2 }}>
        {!s.available ? (
          <Typography variant="body2" color="text.secondary">{s.reason}</Typography>
        ) : (
          <Stack spacing={0.5}>
            {s.reason && <Typography variant="body2" color="text.secondary">{s.reason}</Typography>}
            <Typography variant="body2">
              Definition:{" "}
              <Link href={s.file_url} target="_blank" rel="noopener">{s.file_url}</Link>
              {" · "}
              <Link href={s.history_url} target="_blank" rel="noopener">history</Link>
              {" · "}
              <Link href={s.repo_url} target="_blank" rel="noopener">repository</Link>
            </Typography>
            <Typography variant="body2" color="text.secondary">
              {s.last ? `Last change: ${s.last.message} (${s.last.sha}, ${fmtTime(s.last.when)})` : s.recorded === false && !s.reason ? "Not committed yet: it is when the environment is next created, changed or deployed." : ""}
            </Typography>
            <Typography variant="caption" color="text.secondary">Clone: <code>{s.clone_https}</code> or <code>{s.clone_ssh}</code></Typography>
          </Stack>
        )}
      </Paper>
    </>
  );
}
