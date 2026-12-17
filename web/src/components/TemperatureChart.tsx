import { useEffect, useState } from "react";
import { Box, Button, Paper, Stack, Typography } from "@mui/material";
import { api } from "../api";
import MultiLineChart from "./MultiLineChart";

interface Temps { hours: number; hosts: { id: number; name: string; t: string[]; c: (number | null)[] }[] }

/** The hottest sensor of a KVM host (5-minute readings) for the last day, three days or week. */
export default function TemperatureChart({ hostId }: { hostId: number }) {
  const [hours, setHours] = useState(24);
  const [d, setD] = useState<Temps | null>(null);
  useEffect(() => {
    let live = true;
    const load = () => api.get<Temps>(`/api/dashboard/temperatures?hours=${hours}&host=${hostId}`).then((r) => { if (live) setD(r); }, () => undefined);
    void load();
    const timer = setInterval(load, 60000);
    return () => { live = false; clearInterval(timer); };
  }, [hours, hostId]);
  if (!d || d.hosts.length === 0) return null;
  const to = Date.now(), from = to - hours * 3600e3;
  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack direction="row" sx={{ alignItems: "center", mb: 1 }}>
        <Typography variant="subtitle2">Temperature history</Typography>
        <Box sx={{ flexGrow: 1 }} />
        {[[24, "24 hours"], [72, "3 days"], [168, "7 days"]].map(([h, label]) => (
          <Button key={h} size="small" variant={hours === h ? "contained" : "text"} onClick={() => setHours(h as number)}>{label}</Button>
        ))}
      </Stack>
      <MultiLineChart title="Hottest sensor" unit="°C" from={from} to={to}
        lines={d.hosts.map((h) => ({ name: h.name, points: h.t.map((t, i) => ({ t: new Date(t).getTime(), v: h.c[i] ?? null })) }))} />
    </Paper>
  );
}
