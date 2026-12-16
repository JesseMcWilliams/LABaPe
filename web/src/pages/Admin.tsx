// The Admin area (design §28, O1; question 107): every admin page in one place,
// listed on the left. Admins only; the API enforces the same.
import { Link as RouterLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Alert, Autocomplete, Box, List, ListItemButton, ListItemIcon, ListItemText, Paper, TextField, Typography } from "@mui/material";
import DnsIcon from "@mui/icons-material/Dns";
import LanIcon from "@mui/icons-material/Lan";
import SettingsIcon from "@mui/icons-material/Settings";
import KeyIcon from "@mui/icons-material/Key";
import FactCheckIcon from "@mui/icons-material/FactCheck";
import ReportProblemIcon from "@mui/icons-material/ReportProblem";
import ScreenShareIcon from "@mui/icons-material/ScreenShare";
import HubIcon from "@mui/icons-material/Hub";
import SpeedIcon from "@mui/icons-material/Speed";
import MailOutlineIcon from "@mui/icons-material/MailOutline";
import NotificationsActiveIcon from "@mui/icons-material/NotificationsActive";
import PeopleIcon from "@mui/icons-material/People";
import MonitorHeartIcon from "@mui/icons-material/MonitorHeart";
import CallSplitIcon from "@mui/icons-material/CallSplit";
import NewReleasesIcon from "@mui/icons-material/NewReleases";
import AltRouteIcon from "@mui/icons-material/AltRoute";
import { hasRole, useAuth } from "../App";
import { GROUPS } from "./Settings";

export const ADMIN_PAGES = [
  { path: "hosts", label: "KVM hosts", icon: <DnsIcon />, help: "Register KVM hosts; their load, storage and networks" },
  { path: "networks", label: "Networks", icon: <LanIcon />, help: "The networks VMs may use, their pools and who may deploy on them" },
  { path: "users", label: "Users", icon: <PeopleIcon />, help: "Who has signed in, their tokens and sessions; disable an account" },
  { path: "quotas", label: "Quotas", icon: <SpeedIcon />, help: "Limits on what each user's environments may use" },
  { path: "settings", label: "Settings", icon: <SettingsIcon />, help: "Branding, files, backups, history, syslog, email, directory, stores" },
  { path: "mail", label: "Mail", icon: <MailOutlineIcon />, help: "The stack's mail server (Mailpit): what it caught, and forwarding to real inboxes" },
  { path: "whatsnew", label: "What's new", icon: <NewReleasesIcon />, help: "Release notes since you last looked, and what the last update did or left for you to do" },
  { path: "forgejo", label: "Forgejo", icon: <CallSplitIcon />, help: "Git hosting in the stack: its address, sign-in through the stack's provider, the break-glass account" },
  { path: "dns", label: "DNS", icon: <AltRouteIcon />, help: "The stack's own resolver: the names it answers, where it listens, manual records" },
  { path: "webproxy", label: "Web proxy", icon: <AltRouteIcon />, help: "What Caddy serves in front of the stack, and extra sites behind its certificate" },
  { path: "notifications", label: "Notifications", icon: <NotificationsActiveIcon />, help: "Where alerts go: email, webhooks, ntfy, syslog; rules, quiet hours and reminders" },
  { path: "selftests", label: "Self-tests", icon: <MonitorHeartIcon />, help: "SMART self-test schedule of every host: when they run, the next run, each drive's last result" },
  { path: "secrets", label: "Secrets", icon: <KeyIcon />, help: "Internal secrets, stored secrets and their rotation" },
  { path: "audit", label: "Audit log", icon: <FactCheckIcon />, help: "Who did what, when" },
  { path: "errors", label: "User errors", icon: <ReportProblemIcon />, help: "Requests the app refused and forms the browser blocked" },
  { path: "sessions", label: "Remote sessions", icon: <ScreenShareIcon />, help: "Browser SSH/RDP sessions and their recordings" },
  { path: "links", label: "Linked stacks", icon: <HubIcon />, help: "Other LABaPe stacks linked with this one, and their summaries" },
] as const;
// Auditors (question 118) see the logs only.
const AUDITOR_PAGES = ["audit", "sessions", "links"];

// Words people look for that aren't in a page's name or help line.
const PAGE_WORDS: Record<string, string> = {
  hosts: "libvirt kvm hypervisor server drives disks smart pools ssh", networks: "vlan bridge subnet cidr dhcp gateway",
  users: "accounts tokens sessions disable", settings: "configuration options", mail: "smtp mailpit email inbox relay",
  whatsnew: "update upgrade release changelog notes version agent", forgejo: "git repository mirror runner ci oidc", dns: "resolver coredns names records forwarder hostname",
  webproxy: "caddy sites certificate port listening https reverse proxy", notifications: "alerts webhook ntfy teams slack rules",
  selftests: "smart disk drive health nvme", secrets: "password vault openbao conjur rotation keys store",
  audit: "log history events", errors: "refused failed", sessions: "ssh rdp remote recordings console", links: "director federation peer stacks",
};
interface Hit { label: string; to: string; help: string; words: string }

/** Search over the Admin pages and Settings sections (name, help line and related words); Enter opens the first match. */
function AdminSearch({ pages }: { pages: readonly { path: string; label: string; help: string }[] }) {
  const nav = useNavigate();
  const hits: Hit[] = [
    ...pages.map((p) => ({ label: p.label, to: `/admin/${p.path}`, help: p.help, words: PAGE_WORDS[p.path] ?? "" })),
    ...(pages.some((p) => p.path === "settings")
      ? GROUPS.map((g) => ({ label: `Settings: ${g.label}`, to: `/admin/settings?section=${g.key}`, help: g.help, words: "" })) : []),
  ];
  const match = (h: Hit, q: string) => q.toLowerCase().split(/\s+/).filter(Boolean).every((w) => `${h.label} ${h.help} ${h.words}`.toLowerCase().includes(w));
  return (
    <Autocomplete<Hit> size="small" options={hits} sx={{ m: 1 }} blurOnSelect clearOnBlur value={null}
      filterOptions={(o, st) => o.filter((h) => match(h, st.inputValue))}
      getOptionLabel={(h) => h.label} isOptionEqualToValue={(a, b) => a.to === b.to}
      onChange={(_, h) => { if (h) nav(h.to); }} autoHighlight noOptionsText="No admin page matches"
      renderOption={(props, h) => (
        <li {...props} key={h.to}><Box><Typography variant="body2">{h.label}</Typography>
          <Typography variant="caption" color="text.secondary">{h.help}</Typography></Box></li>
      )}
      renderInput={(params) => <TextField {...params} placeholder="Search admin pages" />} />
  );
}

export default function AdminLayout() {
  const { me } = useAuth();
  const location = useLocation();
  const isAdmin = hasRole(me, "admin");
  if (!isAdmin && !hasRole(me, "auditor")) {
    return <Alert severity="warning">The Admin pages are for admins and auditors.</Alert>;
  }
  const pages = ADMIN_PAGES.filter((p) => isAdmin || AUDITOR_PAGES.includes(p.path));
  const current = location.pathname.split("/")[2] ?? "";
  if (!current || !pages.some((p) => p.path === current)) return <Navigate to={`/admin/${pages[0].path}`} replace />;
  return (
    <Box sx={{ display: "flex", gap: 3, alignItems: "flex-start" }}>
      <Paper variant="outlined" sx={{ width: 220, flexShrink: 0, position: "sticky", top: 16 }}>
        <Typography variant="overline" sx={{ px: 2, pt: 1, display: "block", color: "text.secondary" }}>Admin</Typography>
        <AdminSearch pages={pages} />
        <List dense disablePadding>
          {pages.map((p) => (
            <ListItemButton key={p.path} component={RouterLink} to={`/admin/${p.path}`} selected={current === p.path}
              title={p.help}>
              <ListItemIcon sx={{ minWidth: 36 }}>{p.icon}</ListItemIcon>
              <ListItemText primary={p.label} />
            </ListItemButton>
          ))}
        </List>
      </Paper>
      <Box sx={{ flexGrow: 1, minWidth: 0 }}>
        <Outlet />
      </Box>
    </Box>
  );
}

/** Old URLs (/hosts/3, /settings?tab=x) keep working: they go to the same page under /admin. */
export function ToAdmin() {
  const location = useLocation();
  return <Navigate to={`/admin${location.pathname}${location.search}`} replace />;
}
