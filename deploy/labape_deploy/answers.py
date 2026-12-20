"""Every question the installer can ask: name, prompt, default, validation.

An answer comes from (highest first) --set NAME=VALUE, --config-file, the
saved answers file (on --resume/--step/--start-at), or a prompt. Only the
answers the selected steps need are asked for. Passwords and secrets are
never answers: the OIDC client secret is prompted and written straight to
container/secrets/, and vault passwords are generated into the vault.
"""
from __future__ import annotations

import getpass
import ipaddress
import os
import platform
import re
import socket
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Answer:
    name: str
    prompt: str
    kind: str = "text"                    # text | bool | choice | list | networks
    default: Any = None                   # value or callable(answers) -> value
    choices: tuple = ()
    help: str = ""
    validate: Callable[[Any], str | None] | None = None   # returns an error message
    ask: bool = True                      # False: never prompted, the default is used
    optional: bool = False                # True: an empty value is a valid answer


def files_path_for(vm_storage: str) -> str:
    """Beside the VM folder (F1; the web app's filedist.files_path): the path up to /VMs with /Files
    instead (/data/VMs/LABaPe -> /data/Files), or the VM folder's parent's Files."""
    vm = vm_storage.rstrip("/")
    i = vm.find("/VMs")
    base = vm[:i] if i > 0 else vm.rsplit("/", 1)[0]
    return f"{base}/Files"


def _primary_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return ""


def _forgejo_default(web: str) -> str:
    """git.<domain> for a web name that is a host name in a domain (labape.jlm.abq -> git.jlm.abq); '' for an address."""
    if not web or _is_ip(web):
        return ""
    parts = web.lower().split(".")
    return "git." + ".".join(parts[1:]) if len(parts) > 1 else f"git.{parts[0]}"


def _is_name(v) -> bool:
    return bool(v) and not _is_ip(v) and re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*", str(v)) is not None


def _is_ip(v) -> bool:
    try:
        ipaddress.IPv4Address(str(v))
    except ValueError:
        return False
    return True


def _cidr(v):
    try:
        ipaddress.IPv4Network(str(v), strict=False)
    except ValueError as exc:
        return str(exc)
    return None


ANSWERS: dict[str, Answer] = {a.name: a for a in [
    Answer("InstanceName", "Name for this installation (state files are kept per name)", default="labape", ask=False),
    Answer("ServiceUser", "Linux account that owns the repo, vault and SSH keys and runs the CLI",
           default=lambda a: os.environ.get("SUDO_USER") or "labape"),
    Answer("Profile", "What to install here: full (KVM host + web interface), kvm (KVM host only) or web "
           "(web interface only, driving a remote KVM host over SSH)", kind="choice", choices=("full", "kvm", "web"),
           default="full"),
    Answer("InstallCli", "Install the CLI toolchain on this host (OpenTofu, Packer; jobs on a KVM host need them)?",
           kind="bool", default=lambda a: a.get("Profile", "full") != "web"),
    # The CLI's own configuration (vault, environment.yml, manifests). A KVM host the web interface
    # drives doesn't need it: every job brings its own (question 126).
    Answer("CliCheckout", "Also set up a usable command-line checkout here (vault, environment.yml, manifests)?",
           kind="bool", default=lambda a: a.get("Profile", "full") != "kvm"),
    Answer("InstallWebUi", "Install the web interface (container stack)?", kind="bool",
           default=lambda a: a.get("Profile", "full") != "kvm", ask=False),
    Answer("WorkerPublicKey", "SSH public key of the web interface's worker to authorize for the service user "
           "(from `labape worker-key` or the host's page; empty: skip)", default="", optional=True),
    Answer("RemoteKvmUri", "libvirt URI of the KVM host this web interface drives",
           default=lambda a: f"qemu+ssh://{a.get('ServiceUser', 'labape')}@kvm-host/system",
           validate=lambda v: None if str(v).startswith("qemu+ssh://") and "@" in str(v)
           else "use qemu+ssh://user@host/system"),
    Answer("KvmHostName", "Name of this KVM host in the web interface", default=lambda a: socket.gethostname().split(".")[0]),
    Answer("VmStoragePath", "Directory for VM disks", default="/data/VMs/LABaPe"),
    Answer("TemplateStoragePath", "Directory for the template library",
           default=lambda a: a.get("VmStoragePath", "/data/VMs/LABaPe").rstrip("/") + "/templates"),
    Answer("IsoPath", "Directory holding OS installation ISOs", default="/data/OS_Images"),
    Answer("FilesPath", "Directory for this host's copies of LABaPe's files (ISOs, Installers, Other under it)",
           default=lambda a: files_path_for(a.get("VmStoragePath", "/data/VMs/LABaPe"))),
    Answer("DomainName", "Active Directory domain for lab environments", default="labape.test"),
    Answer("NetbiosName", "NetBIOS name of that domain", default=lambda a: a.get("DomainName", "labape").split(".")[0].upper()[:15]),
    Answer("ManagementSource", "IP or CIDR that manages the lab VMs (SSH firewall scoping)", default=lambda a: _primary_ip()),
    Answer("Networks", "VM networks", kind="networks", default=lambda a: [],
           help="Each VM network: a name, the host bridge (created on a NIC if needed), its addressing rules."),
    Answer("DefaultNetwork", "Default network for host groups that don't name one",
           default=lambda a: (a.get("Networks") or [{}])[0].get("Name", "")),
    Answer("WebHostname", "Hostname (or IP) browsers use for the web interface", default=lambda a: _primary_ip()),
    # labape-ca: the web interface's certificate from LABaPe's platform CA, so browsers trust one root,
    # the same one the VMs' certificates chain to (download it from the dashboard).
    Answer("Tls", "HTTPS certificate: 'labape-ca' (LABaPe's platform CA, recommended), 'internal' (Caddy's own CA) "
           "or an email address for ACME", default="labape-ca"),
    # Asked only when /etc/mdadm/mdadm.conf already has a PROGRAM line of its own (mdadm runs just one).
    Answer("ReplaceRaidProgram", "mdadm.conf already has a PROGRAM line: replace it with LABaPe's (array events to syslog)?",
           kind="bool", default=False),
    # The stack's Mailpit takes mail on port 1025 inside the stack; it is published on MailBind so the
    # hosts' own mail (a failing disk, mdadm) can reach it. A KVM host the web interface prepares is
    # given the stack's address; empty: no mail program is set up.
    Answer("MailBind", "Address the stack's mail server (Mailpit, SMTP 1025) is published on (127.0.0.1: this host only)",
           default=lambda a: _primary_ip() or "127.0.0.1", ask=False,
           validate=lambda v: None if _is_ip(v) else "give an IPv4 address"),
    Answer("AlertMailHost", "Mail server for this host's own mail, host:port (the stack's Mailpit; empty: none)",
           default=lambda a: "" if a.get("Profile", "full") == "kvm" or not _primary_ip() else f"{_primary_ip()}:1025", optional=True,
           validate=lambda v: None if not v or re.fullmatch(r"[A-Za-z0-9._-]+(:\d{1,5})?", str(v)) else "host or host:port"),
    # SMART self-tests (Prereq.SmartTests; the web interface sets both per host): smartd's -s expression and the
    # drives to leave out, comma separated. An empty schedule means no tests.
    Answer("SmartSchedule", "smartd self-test schedule, its -s expression (empty: no scheduled self-tests)",
           default="S/../../7/02|L/../01/./03", ask=False, optional=True),
    Answer("SmartSkip", "Drives smartd leaves out of the self-tests, comma separated (e.g. /dev/sdb)",
           default="", ask=False, optional=True),
    Answer("SmartctlBackports", "Debian 12 with an NVMe drive: install smartmontools 7.4 from bookworm-backports (7.3 can't self-test NVMe)?",
           kind="bool", default=False, ask=False, optional=True),
    Answer("ContainerRuntime", "Container runtime", kind="choice", choices=("docker", "podman"), default="docker"),
    # Services the web interface's stack runs (question 140): each defaults to yes. OpenBao is
    # always installed (the update agent's login and the boot-time unseal use it).
    # Conjur's image is amd64 only: off by default on ARM (a Raspberry Pi; design §29.6).
    Answer("InstallConjur", "Install CyberArk Conjur as a second secret store (OpenBao is always installed)?",
           kind="bool", default=lambda a: platform.machine().lower() not in ("aarch64", "arm64")),
    Answer("InstallSyslog", "Install the syslog collector (UDP/TCP 514, TLS 6514) with its database and the Syslog tab?",
           kind="bool", default=True),
    Answer("SyslogBind", "Address the syslog collector listens on (0.0.0.0: every address)",
           default=lambda a: _primary_ip() or "0.0.0.0",
           validate=lambda v: None if _is_ip(v) else "give an IPv4 address, or 0.0.0.0 for every address"),
    Answer("InstallRemoteAccess", "Install browser remote access (guacd: SSH, RDP and VM consoles)?", kind="bool",
           default=True),
    Answer("InstallForgejo", "Install Forgejo (git hosting) in the stack, signed in through the stack's provider?",
           kind="bool", default=True),
    Answer("ForgejoHostname", "Name Forgejo answers to (it must resolve to this host)",
           default=lambda a: _forgejo_default(a.get("WebHostname", "")), validate=lambda v: None if _is_name(v) else
           "give a host name such as git.example.lan (not an address)"),
    Answer("ForgejoSshPort", "Port Forgejo's git-over-SSH server is published on (the host's own sshd keeps 22)",
           default="2222", validate=lambda v: None if str(v).isdigit() and 1 <= int(v) <= 65535 else "give a port number"),
    # The mailbox server (design §95, Stalwart): off by default; it needs the update agent to start it.
    Answer("InstallMailbox", "Install the mailbox server (a real mailbox for each user, read over IMAPS)? Needs the update agent",
           kind="bool", default=False),
    Answer("MailDomain", "Internal email domain (the part after @ in the users' addresses, e.g. lab.lan)",
           default=lambda a: "" if _is_ip(a.get("WebHostname", "")) else ".".join(str(a.get("WebHostname", "")).lower().split(".")[1:]),
           validate=lambda v: None if _is_name(v) and "." in str(v) else "give a domain such as lab.lan (not an address)"),
    Answer("MailboxHostname", "Name mail clients use for the mailbox server (it must resolve to this host)",
           default=lambda a: f"mail.{a.get('MailDomain')}" if a.get("MailDomain") else "",
           validate=lambda v: None if _is_name(v) else "give a host name such as mail.lab.lan (not an address)"),
    Answer("InstallUpdateAgent", "Install the update agent (updates and secret rotation from the web interface)?",
           kind="bool", default=True),
    # An answer file from before this question that named an existing provider (or none) keeps it.
    Answer("InstallAuthentik", "Install Authentik with LABaPe as its sign-in provider?", kind="bool",
           default=lambda a: a.get("AuthMode") in (None, "test-authentik")),
    Answer("PlatformStore", "Secret store for LABaPe's own secrets", kind="choice",
           choices=("openbao", "conjur"), default="openbao"),
    # Only asked when Authentik isn't installed with LABaPe (question 130): then a throwaway Authentik
    # gives the first sign-in unless an existing provider is named.
    Answer("AuthMode", "Sign-in: an existing OIDC provider, a throwaway test Authentik for the first sign-in, or none "
           "(break-glass only)", kind="choice", choices=("existing", "test-authentik", "none"), default="test-authentik"),
    Answer("OidcIssuer", "OIDC issuer URL (e.g. https://authentik.example/application/o/labape/)"),
    Answer("OidcClientId", "OIDC client ID", default="labape"),
    # Your own Authentik administrator login, created with the Authentik that comes with LABaPe, so people don't
    # sign in as akadmin (which stays for LABaPe's own checks and rotation). The password is asked separately,
    # once, before the steps run, and is never saved (install-labape.py, steps.ask_authentik_admin_password).
    Answer("AuthentikAdminUser", "Your own Authentik administrator login (akadmin stays for LABaPe's own use)", default=lambda a: (a.get("ServiceUser") or "").replace("_", "") or "admin", optional=True,
           validate=lambda v: None if not v or (re.fullmatch(r"[a-z][a-z0-9_.-]{1,31}", str(v)) and v != "akadmin")
           else "lower case letters, digits, . _ - (2-32, starting with a letter), and not akadmin"),
    Answer("AuthentikAdminEmail", "Email address for that login",
           default=lambda a: f"{a.get('AuthentikAdminUser') or 'admin'}@{a.get('WebHostname') or 'labape.local'}",
           validate=lambda v: None if "@" in str(v) else "an email address"),
    Answer("AdminGroups", "Authentik groups that get the admin role, besides labape-admins", kind="list", default=lambda a: []),
    # Templates are built from the web interface (question 129); an answer file may still list some.
    Answer("TemplatesToBuild", "Templates to build now, as os-key:name (e.g. rocky9:rocky9-base-2026.10); empty for none",
           kind="list", default=lambda a: [], ask=False),
    Answer("TofuVersion", "OpenTofu version", default="1.12.14", ask=False),
    Answer("PackerVersion", "Packer version", default="1.16.1", ask=False),
    Answer("AnsibleCoreVersion", "ansible-core version", default="2.21.4", ask=False),
]}

for _a in ("OidcIssuer",):
    ANSWERS[_a].validate = lambda v: None if str(v).startswith(("http://", "https://")) else "must be an http(s) URL"


@dataclass
class Resolver:
    """Holds the answers for one run and prompts for missing ones."""

    answers: dict = field(default_factory=dict)
    answered: set = field(default_factory=set)
    interactive: bool = True
    prompted: list = field(default_factory=list)       # names asked this run, in order
    secret_inputs: dict = field(default_factory=dict)  # passwords asked this run: in memory only, never saved

    def add(self, source: dict, overwrite: bool = False) -> None:
        for k, v in source.items():
            if overwrite or k not in self.answered:
                self.answers[k] = v
                self.answered.add(k)

    def get(self, name: str):
        return self.need(name)

    def need(self, name: str):
        """The answer, prompting (or defaulting) if it isn't set yet."""
        if name in self.answered:
            return self.answers[name]
        a = ANSWERS[name]
        default = a.default(self.answers) if callable(a.default) else a.default
        if not a.ask or not self.interactive:
            if default in (None, "") and a.ask and not a.optional:
                raise SystemExit(f"error: {name} is required ({a.prompt}); pass it with --set {name}=... "
                                 f"or in --config-file (not prompting: no terminal).")
            value = default
        else:
            value = self._prompt(a, default)
            self.prompted.append(name)
        self.answers[name] = value
        self.answered.add(name)
        return value

    def _prompt(self, a: Answer, default):
        if a.help:
            print(f"\n{a.help}")
        while True:
            if a.kind == "bool":
                d = "Y/n" if default else "y/N"
                raw = input(f"{a.prompt} ({d}) ").strip().lower()
                value = default if raw == "" else raw.startswith("y")
            elif a.kind == "choice":
                raw = input(f"{a.prompt} [{'/'.join(a.choices)}] ({default}) ").strip()
                value = raw or default
                if value not in a.choices:
                    print(f"  must be one of: {', '.join(a.choices)}")
                    continue
            elif a.kind == "list":
                raw = input(f"{a.prompt} (comma-separated) [{', '.join(default or []) or 'none'}] ").strip()
                value = [x.strip() for x in raw.split(",") if x.strip()] if raw else list(default or [])
            elif a.kind == "networks":
                value = prompt_networks()
            else:
                shown = f" [{default}]" if default not in (None, "") else ""
                raw = input(f"{a.prompt}{shown}: ").strip()
                value = raw or default
                if value in (None, ""):
                    print("  this value is required")
                    continue
            err = a.validate(value) if a.validate else None
            if err:
                print(f"  {err}")
                continue
            return value


def _ask(prompt: str, default: str = "", validate=None, required: bool = True) -> str:
    while True:
        shown = f" [{default}]" if default else ""
        v = input(f"  {prompt}{shown}: ").strip() or default
        if not v and not required:
            return ""
        if not v:
            print("    required")
            continue
        err = validate(v) if validate else None
        if err:
            print(f"    {err}")
            continue
        return v


def _csv(prompt: str, default: str = "") -> list[str]:
    raw = input(f"  {prompt}{f' [{default}]' if default else ''}: ").strip() or default
    return [x.strip() for x in raw.split(",") if x.strip()]


def prompt_networks() -> list[dict]:
    """Interactive entry of the VM network catalog."""
    nets: list[dict] = []
    while True:
        more = "another" if nets else "a"
        if input(f"Add {more} VM network? ({'y/N' if nets else 'Y/n'}) ").strip().lower() not in (
                ("y", "yes") if nets else ("", "y", "yes")):
            if nets:
                return nets
            print("  at least one VM network is needed")
            continue
        name = _ask("Network name (e.g. lab-vlan48)")
        cidr = _ask("Network CIDR (e.g. 172.21.48.0/22)", validate=_cidr)
        net = ipaddress.IPv4Network(cidr, strict=False)
        gateway = _ask("Gateway", str(net.network_address + 1))
        dns = _csv("DNS servers", gateway)
        bridge = _ask("Host bridge for it (e.g. br1)")
        nic = _ask("Physical NIC to build the bridge on, if it doesn't exist yet (empty: the bridge exists)",
                   required=False)
        host_addr = "dhcp"
        if nic:
            host_addr = _ask("Host address on the bridge: dhcp (needed to find DHCP VMs) or none", "dhcp",
                             validate=lambda v: None if v in ("dhcp", "none") else "dhcp or none")
        modes = _csv("Allowed addressing (static, dhcp)", "static,dhcp")
        pools = _csv("Static pools LABaPe may assign (a-b, ...)") if "static" in modes else []
        dhcp = _csv("The DHCP server's scope (a-b, ...)") if "dhcp" in modes else []
        reserved = _csv("Reserved ranges, never assigned (a-b, ...; empty for none)")
        groups = _csv("Limit to these groups (empty: anyone who deploys)")
        nets.append({"Name": name, "Cidr": cidr, "Gateway": gateway, "DnsServers": dns, "Bridge": bridge,
                     "Nic": nic, "HostAddress": host_addr, "Addressing": modes, "StaticPools": pools,
                     "DhcpRanges": dhcp, "Reserved": reserved, "AllowedGroups": groups})
